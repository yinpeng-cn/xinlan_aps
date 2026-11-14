-- 补齐 MES 下发/派工导出按钮权限。
-- 幂等，可在已有数据库上执行；不会覆盖普通角色的其他授权。
BEGIN;

INSERT INTO sys_menu (
    uuid, tenant_id, name, title, type, "order", permission,
    hidden, keep_alive, always_show, affix, parent_id,
    status, description, created_time, updated_time
)
VALUES (
    'xinlan-schedule-dispatch', '1', 'XinlanScheduleDispatch',
    '下发MES/导出派工', 3, 3398,
    'module_xinlan:schedule:dispatch', TRUE, FALSE, FALSE, FALSE, NULL,
    '0', '导出派工包并下发MES', NOW(), NOW()
)
ON CONFLICT (uuid) DO UPDATE SET
    type = EXCLUDED.type,
    title = EXCLUDED.title,
    permission = EXCLUDED.permission,
    hidden = TRUE,
    status = '0',
    description = EXCLUDED.description,
    updated_time = NOW();

INSERT INTO sys_role_menus (tenant_id, role_id, menu_id)
SELECT role.tenant_id, role.id, menu.id
FROM sys_role AS role
CROSS JOIN sys_menu AS menu
WHERE role.code = 'ADMIN'
  AND role.status = '0'
  AND menu.uuid = 'xinlan-schedule-dispatch'
  AND NOT EXISTS (
      SELECT 1
      FROM sys_role_menus AS existing_grant
      WHERE existing_grant.tenant_id = role.tenant_id
        AND existing_grant.role_id = role.id
        AND existing_grant.menu_id = menu.id
  );

COMMIT;
