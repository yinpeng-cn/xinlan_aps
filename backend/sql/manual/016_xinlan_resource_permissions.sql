-- 车间日历、织轴和钢筘资源模块权限。
-- 只新增或更新权限定义，不删除业务数据，也不修改 Redis 配置。

BEGIN;

INSERT INTO sys_menu (
    uuid, tenant_id, name, title, type, "order", permission,
    hidden, keep_alive, always_show, affix, parent_id,
    status, description, created_time, updated_time
)
VALUES
    ('xinlan-calendar-query', '1', 'XinlanCalendarQuery', '车间日历查询', 3, 320,
     'module_xinlan:calendar:query', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '车间日历查询和同步权限', NOW(), NOW()),
    ('xinlan-calendar-create', '1', 'XinlanCalendarCreate', '车间日历新增', 3, 321,
     'module_xinlan:calendar:create', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '车间日历新增权限', NOW(), NOW()),
    ('xinlan-calendar-update', '1', 'XinlanCalendarUpdate', '车间日历修改', 3, 322,
     'module_xinlan:calendar:update', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '车间日历修改权限', NOW(), NOW()),
    ('xinlan-calendar-delete', '1', 'XinlanCalendarDelete', '车间日历删除', 3, 323,
     'module_xinlan:calendar:delete', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '车间日历删除权限', NOW(), NOW()),
    ('xinlan-beam-query', '1', 'XinlanBeamQuery', '织轴查询', 3, 324,
     'module_xinlan:beam:query', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '织轴台账和需求预测查询权限', NOW(), NOW()),
    ('xinlan-beam-create', '1', 'XinlanBeamCreate', '织轴新增', 3, 325,
     'module_xinlan:beam:create', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '织轴新增权限', NOW(), NOW()),
    ('xinlan-beam-update', '1', 'XinlanBeamUpdate', '织轴修改', 3, 326,
     'module_xinlan:beam:update', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '织轴修改权限', NOW(), NOW()),
    ('xinlan-beam-delete', '1', 'XinlanBeamDelete', '织轴删除', 3, 327,
     'module_xinlan:beam:delete', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '织轴删除权限', NOW(), NOW()),
    ('xinlan-reed-query', '1', 'XinlanReedQuery', '钢筘查询', 3, 328,
     'module_xinlan:reed:query', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '钢筘库存查询权限', NOW(), NOW()),
    ('xinlan-reed-create', '1', 'XinlanReedCreate', '钢筘新增', 3, 329,
     'module_xinlan:reed:create', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '钢筘新增权限', NOW(), NOW()),
    ('xinlan-reed-update', '1', 'XinlanReedUpdate', '钢筘修改', 3, 330,
     'module_xinlan:reed:update', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '钢筘修改权限', NOW(), NOW()),
    ('xinlan-reed-delete', '1', 'XinlanReedDelete', '钢筘删除', 3, 331,
     'module_xinlan:reed:delete', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '钢筘删除权限', NOW(), NOW())
ON CONFLICT (uuid) DO UPDATE SET
    type = EXCLUDED.type,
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
  AND menu.permission LIKE 'module_xinlan:%'
  AND menu.permission IN (
      'module_xinlan:calendar:query', 'module_xinlan:calendar:create',
      'module_xinlan:calendar:update', 'module_xinlan:calendar:delete',
      'module_xinlan:beam:query', 'module_xinlan:beam:create',
      'module_xinlan:beam:update', 'module_xinlan:beam:delete',
      'module_xinlan:reed:query', 'module_xinlan:reed:create',
      'module_xinlan:reed:update', 'module_xinlan:reed:delete'
  )
  AND NOT EXISTS (
      SELECT 1 FROM sys_role_menus AS existing_grant
      WHERE existing_grant.tenant_id = role.tenant_id
        AND existing_grant.role_id = role.id
        AND existing_grant.menu_id = menu.id
  );

COMMIT;
