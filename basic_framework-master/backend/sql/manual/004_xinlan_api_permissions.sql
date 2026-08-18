-- Xinlan API permissions for PostgreSQL.
-- This script is idempotent: running it repeatedly does not create duplicates.
-- The hidden menu nodes only carry backend permissions and do not add visible pages.

BEGIN;

DO $$
DECLARE
    xinlan_root_id INTEGER;
    customer_menu_id INTEGER;
    process_route_menu_id INTEGER;
    process_operation_menu_id INTEGER;
BEGIN
    INSERT INTO sys_menu (
        uuid, tenant_id, name, title, type, "order", permission,
        hidden, keep_alive, always_show, affix, parent_id,
        status, description, created_time, updated_time
    ) VALUES (
        'xinlan-api-permission-root', '1', 'XinlanApiPermissions', '鑫兰接口权限',
        1, 900, NULL, TRUE, FALSE, FALSE, FALSE, NULL,
        '0', '鑫兰接口权限的隐藏目录', NOW(), NOW()
    )
    ON CONFLICT (uuid) DO UPDATE SET
        name = EXCLUDED.name,
        title = EXCLUDED.title,
        hidden = TRUE,
        status = '0',
        updated_time = NOW()
    RETURNING id INTO xinlan_root_id;

    INSERT INTO sys_menu (
        uuid, tenant_id, name, title, type, "order", permission,
        hidden, keep_alive, always_show, affix, parent_id,
        status, description, created_time, updated_time
    ) VALUES (
        'xinlan-customer-query', '1', 'XinlanCustomerQuery', '客户查询',
        2, 1, 'module_xinlan:customer:query', TRUE, FALSE, FALSE, FALSE, xinlan_root_id,
        '0', '查询客户列表和详情', NOW(), NOW()
    )
    ON CONFLICT (uuid) DO UPDATE SET
        permission = EXCLUDED.permission,
        parent_id = xinlan_root_id,
        status = '0',
        updated_time = NOW()
    RETURNING id INTO customer_menu_id;

    INSERT INTO sys_menu (
        uuid, tenant_id, name, title, type, "order", permission,
        hidden, keep_alive, always_show, affix, parent_id,
        status, description, created_time, updated_time
    ) VALUES
        ('xinlan-customer-create', '1', 'XinlanCustomerCreate', '客户新增', 3, 2,
         'module_xinlan:customer:create', TRUE, FALSE, FALSE, FALSE, customer_menu_id,
         '0', '新增客户', NOW(), NOW()),
        ('xinlan-customer-update', '1', 'XinlanCustomerUpdate', '客户修改', 3, 3,
         'module_xinlan:customer:update', TRUE, FALSE, FALSE, FALSE, customer_menu_id,
         '0', '修改客户', NOW(), NOW()),
        ('xinlan-customer-delete', '1', 'XinlanCustomerDelete', '客户删除', 3, 4,
         'module_xinlan:customer:delete', TRUE, FALSE, FALSE, FALSE, customer_menu_id,
         '0', '删除客户', NOW(), NOW())
    ON CONFLICT (uuid) DO UPDATE SET
        permission = EXCLUDED.permission,
        parent_id = EXCLUDED.parent_id,
        status = '0',
        updated_time = NOW();

    INSERT INTO sys_menu (
        uuid, tenant_id, name, title, type, "order", permission,
        hidden, keep_alive, always_show, affix, parent_id,
        status, description, created_time, updated_time
    ) VALUES (
        'xinlan-process-route-query', '1', 'XinlanProcessRouteQuery', '工艺路线查询',
        2, 10, 'module_xinlan:process_route:query', TRUE, FALSE, FALSE, FALSE, xinlan_root_id,
        '0', '查询工艺路线列表和详情', NOW(), NOW()
    )
    ON CONFLICT (uuid) DO UPDATE SET
        permission = EXCLUDED.permission,
        parent_id = xinlan_root_id,
        status = '0',
        updated_time = NOW()
    RETURNING id INTO process_route_menu_id;

    INSERT INTO sys_menu (
        uuid, tenant_id, name, title, type, "order", permission,
        hidden, keep_alive, always_show, affix, parent_id,
        status, description, created_time, updated_time
    ) VALUES
        ('xinlan-process-route-create', '1', 'XinlanProcessRouteCreate', '工艺路线新增', 3, 11,
         'module_xinlan:process_route:create', TRUE, FALSE, FALSE, FALSE, process_route_menu_id,
         '0', '新增工艺路线', NOW(), NOW()),
        ('xinlan-process-route-update', '1', 'XinlanProcessRouteUpdate', '工艺路线修改', 3, 12,
         'module_xinlan:process_route:update', TRUE, FALSE, FALSE, FALSE, process_route_menu_id,
         '0', '修改工艺路线', NOW(), NOW()),
        ('xinlan-process-route-delete', '1', 'XinlanProcessRouteDelete', '工艺路线停用', 3, 13,
         'module_xinlan:process_route:delete', TRUE, FALSE, FALSE, FALSE, process_route_menu_id,
         '0', '停用工艺路线', NOW(), NOW())
    ON CONFLICT (uuid) DO UPDATE SET
        permission = EXCLUDED.permission,
        parent_id = EXCLUDED.parent_id,
        status = '0',
        updated_time = NOW();

    INSERT INTO sys_menu (
        uuid, tenant_id, name, title, type, "order", permission,
        hidden, keep_alive, always_show, affix, parent_id,
        status, description, created_time, updated_time
    ) VALUES (
        'xinlan-process-operation-query', '1', 'XinlanProcessOperationQuery', '工艺步骤查询',
        2, 20, 'module_xinlan:process_operation:query', TRUE, FALSE, FALSE, FALSE, xinlan_root_id,
        '0', '查询工艺步骤列表和详情', NOW(), NOW()
    )
    ON CONFLICT (uuid) DO UPDATE SET
        permission = EXCLUDED.permission,
        parent_id = xinlan_root_id,
        status = '0',
        updated_time = NOW()
    RETURNING id INTO process_operation_menu_id;

    INSERT INTO sys_menu (
        uuid, tenant_id, name, title, type, "order", permission,
        hidden, keep_alive, always_show, affix, parent_id,
        status, description, created_time, updated_time
    ) VALUES
        ('xinlan-process-operation-create', '1', 'XinlanProcessOperationCreate', '工艺步骤新增', 3, 21,
         'module_xinlan:process_operation:create', TRUE, FALSE, FALSE, FALSE, process_operation_menu_id,
         '0', '新增工艺步骤', NOW(), NOW()),
        ('xinlan-process-operation-update', '1', 'XinlanProcessOperationUpdate', '工艺步骤修改', 3, 22,
         'module_xinlan:process_operation:update', TRUE, FALSE, FALSE, FALSE, process_operation_menu_id,
         '0', '修改工艺步骤', NOW(), NOW()),
        ('xinlan-process-operation-delete', '1', 'XinlanProcessOperationDelete', '工艺步骤停用', 3, 23,
         'module_xinlan:process_operation:delete', TRUE, FALSE, FALSE, FALSE, process_operation_menu_id,
         '0', '停用工艺步骤', NOW(), NOW())
    ON CONFLICT (uuid) DO UPDATE SET
        permission = EXCLUDED.permission,
        parent_id = EXCLUDED.parent_id,
        status = '0',
        updated_time = NOW();
END $$;

-- Existing ADMIN roles receive the new permissions. Other roles can be granted
-- only the required actions through the role permission management interface.
INSERT INTO sys_role_menus (tenant_id, role_id, menu_id)
SELECT role.tenant_id, role.id, menu.id
FROM sys_role AS role
CROSS JOIN sys_menu AS menu
WHERE role.code = 'ADMIN'
  AND role.status = '0'
  AND menu.permission LIKE 'module_xinlan:%'
  AND NOT EXISTS (
      SELECT 1
      FROM sys_role_menus AS existing_grant
      WHERE existing_grant.tenant_id = role.tenant_id
        AND existing_grant.role_id = role.id
        AND existing_grant.menu_id = menu.id
  );

COMMIT;
