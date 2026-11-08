-- 计划排产模块权限定义；只新增权限，不修改 Redis 配置和业务数据。
BEGIN;

INSERT INTO sys_menu (
    uuid, tenant_id, name, title, type, "order", permission,
    hidden, keep_alive, always_show, affix, parent_id,
    status, description, created_time, updated_time
)
VALUES
    ('xinlan-schedule-generate', '1', 'XinlanScheduleGenerate', '生成试排方案', 3, 339,
     'module_xinlan:schedule:generate', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '根据本地批次、工艺、设备和日历生成可追溯试排方案', NOW(), NOW()),
    ('xinlan-schedule-query', '1', 'XinlanScheduleQuery', '计划排产查询', 3, 340,
     'module_xinlan:schedule:query', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '查询排产方案、排产任务和联动排产总览', NOW(), NOW()),
    ('xinlan-schedule-confirm', '1', 'XinlanScheduleConfirm', '确认排产方案', 3, 341,
     'module_xinlan:schedule:confirm', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '确认排产方案', NOW(), NOW()),
    ('xinlan-schedule-adjust', '1', 'XinlanScheduleAdjust', '调整排产任务', 3, 342,
     'module_xinlan:schedule:adjust', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '调整未锁定的排产任务', NOW(), NOW()),
    ('xinlan-schedule-lock', '1', 'XinlanScheduleLock', '锁定排产任务', 3, 343,
     'module_xinlan:schedule:lock', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '锁定排产任务并记录锁定事件', NOW(), NOW()),
    ('xinlan-schedule-unlock', '1', 'XinlanScheduleUnlock', '解锁排产任务', 3, 344,
     'module_xinlan:schedule:unlock', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '按原因解锁排产任务并记录事件', NOW(), NOW()),
    ('xinlan-schedule-insert-analysis', '1', 'XinlanScheduleInsertAnalysis', '插单分析', 3, 345,
     'module_xinlan:schedule:insert_analysis', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '只读试算插单的资源和交期影响，不创建排产任务', NOW(), NOW()),
    ('xinlan-schedule-load', '1', 'XinlanScheduleLoad', '设备负荷查询', 3, 346,
     'module_xinlan:schedule:load', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '按设备日历、排产任务和锁定占用计算设备负荷', NOW(), NOW())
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
  AND menu.permission IN (
      'module_xinlan:schedule:generate', 'module_xinlan:schedule:query', 'module_xinlan:schedule:confirm',
      'module_xinlan:schedule:adjust', 'module_xinlan:schedule:lock',
      'module_xinlan:schedule:unlock', 'module_xinlan:schedule:insert_analysis',
      'module_xinlan:schedule:load'
  )
  AND NOT EXISTS (
      SELECT 1 FROM sys_role_menus AS existing_grant
      WHERE existing_grant.tenant_id = role.tenant_id
        AND existing_grant.role_id = role.id
        AND existing_grant.menu_id = menu.id
  );

COMMIT;
