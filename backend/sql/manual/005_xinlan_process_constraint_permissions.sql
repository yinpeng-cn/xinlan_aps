-- Xinlan 工艺约束与设备能力映射接口权限。
-- 本脚本可重复执行，不创建前端菜单，只创建隐藏的按钮权限。

BEGIN;

INSERT INTO sys_menu (
    uuid, tenant_id, name, title, type, "order", permission,
    hidden, keep_alive, always_show, affix, parent_id,
    status, description, created_time, updated_time
)
VALUES
    ('xinlan-process-precedence-query', '1', 'XinlanProcessPrecedenceQuery', '工序前后置关系查询', 3, 30,
     'module_xinlan:process_precedence:query', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '查询工序前后置关系', NOW(), NOW()),
    ('xinlan-process-precedence-create', '1', 'XinlanProcessPrecedenceCreate', '工序前后置关系新增', 3, 31,
     'module_xinlan:process_precedence:create', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '新增工序前后置关系', NOW(), NOW()),
    ('xinlan-process-precedence-update', '1', 'XinlanProcessPrecedenceUpdate', '工序前后置关系修改', 3, 32,
     'module_xinlan:process_precedence:update', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '修改工序前后置关系', NOW(), NOW()),
    ('xinlan-process-precedence-delete', '1', 'XinlanProcessPrecedenceDelete', '工序前后置关系删除', 3, 33,
     'module_xinlan:process_precedence:delete', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '删除工序前后置关系', NOW(), NOW()),
    ('xinlan-resource-mapping-query', '1', 'XinlanResourceMappingQuery', '设备能力映射查询', 3, 40,
     'module_xinlan:resource_mapping:query', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '查询产品设备能力映射', NOW(), NOW()),
    ('xinlan-resource-mapping-create', '1', 'XinlanResourceMappingCreate', '设备能力映射新增', 3, 41,
     'module_xinlan:resource_mapping:create', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '新增产品设备能力映射', NOW(), NOW()),
    ('xinlan-resource-mapping-update', '1', 'XinlanResourceMappingUpdate', '设备能力映射修改', 3, 42,
     'module_xinlan:resource_mapping:update', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '修改产品设备能力映射', NOW(), NOW()),
    ('xinlan-resource-mapping-delete', '1', 'XinlanResourceMappingDelete', '设备能力映射停用', 3, 43,
     'module_xinlan:resource_mapping:delete', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '停用产品设备能力映射', NOW(), NOW())
ON CONFLICT (uuid) DO UPDATE SET
    type = 3,
    permission = EXCLUDED.permission,
    hidden = TRUE,
    parent_id = NULL,
    status = '0',
    updated_time = NOW();

-- ADMIN 角色自动获得新接口权限，其他角色仍需在权限管理中单独分配。
INSERT INTO sys_role_menus (tenant_id, role_id, menu_id)
SELECT role.tenant_id, role.id, menu.id
FROM sys_role AS role
CROSS JOIN sys_menu AS menu
WHERE role.code = 'ADMIN'
  AND role.status = '0'
  AND menu.permission IN (
      'module_xinlan:process_precedence:query',
      'module_xinlan:process_precedence:create',
      'module_xinlan:process_precedence:update',
      'module_xinlan:process_precedence:delete',
      'module_xinlan:resource_mapping:query',
      'module_xinlan:resource_mapping:create',
      'module_xinlan:resource_mapping:update',
      'module_xinlan:resource_mapping:delete'
  )
  AND NOT EXISTS (
      SELECT 1
      FROM sys_role_menus AS existing_grant
      WHERE existing_grant.tenant_id = role.tenant_id
        AND existing_grant.role_id = role.id
        AND existing_grant.menu_id = menu.id
  );

COMMIT;
