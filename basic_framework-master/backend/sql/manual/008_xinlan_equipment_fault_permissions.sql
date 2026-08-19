-- Xinlan 设备状态与停机记录页面权限。
-- 该模块只读展示 ERP/MES 或当前 PostgreSQL 中的设备快照。

BEGIN;

INSERT INTO sys_menu (
  uuid, tenant_id, name, title, type, "order", permission,
  hidden, keep_alive, always_show, affix, parent_id,
  status, description, created_time, updated_time
)
VALUES (
  'xinlan-equipment-fault-query', '1', 'XinlanEquipmentFaultQuery',
  '设备状态与停机记录查询', 3, 44,
  'module_xinlan:equipment_fault:query',
  TRUE, FALSE, FALSE, FALSE, NULL,
  '0', '查询设备状态、停机记录和排产影响', NOW(), NOW()
)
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
  AND menu.permission = 'module_xinlan:equipment_fault:query'
  AND NOT EXISTS (
    SELECT 1
    FROM sys_role_menus AS existing_grant
    WHERE existing_grant.tenant_id = role.tenant_id
      AND existing_grant.role_id = role.id
      AND existing_grant.menu_id = menu.id
  );

COMMIT;
