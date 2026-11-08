/*
 * 鑫兰 APS 角色权限口径：与高保真页面的 6 个角色一致。
 * 幂等补齐 sys_role、sys_menu / sys_role_menus，不修改用户绑定、业务数据和超级管理员账号。
 * 执行后需清理 Redis 用户权限缓存，重新登录验证。
 */
BEGIN;

-- 高保真页面固定展示的业务角色。按 code 幂等补齐，已有角色只校正名称、排序和启用状态；
-- 不删除已有角色，也不修改 sys_user_roles，避免影响现有账号绑定。
WITH required_roles(code, name, role_order, data_scope, description) AS (
    VALUES
      ('ADMIN', '系统管理员', 1, 4, '系统管理员：全部模块、全部数据与高风险操作'),
      ('PLAN_SUPERVISOR', '计划主管', 2, 4, '计划主管：排产审批、锁定解锁与计划规则维护'),
      ('PLANNER', '计划员', 3, 4, '计划员：辅助排程、正式排产与计划调整'),
      ('SALES', '销售员', 4, 2, '销售员：查看客户与订单相关排程数据'),
      ('WORKSHOP', '车间主任', 5, 3, '车间主任：查看本部门生产与资源排程'),
      ('MAINTENANCE', '维修员', 6, 3, '维修员：查看设备状态与维修相关数据')
)
INSERT INTO sys_role (
    uuid, tenant_id, name, code, "order", data_scope, status,
    description, created_time, updated_time
)
SELECT 'xinlan-hf-role-' || lower(rr.code), '1', rr.name, rr.code,
       rr.role_order, rr.data_scope, '0', rr.description, NOW(), NOW()
FROM required_roles rr
WHERE NOT EXISTS (
    SELECT 1 FROM sys_role r
    WHERE r.tenant_id = '1' AND r.code = rr.code
);

-- 统一显示名称和顺序，但保留已有数据范围等业务配置；重复执行不会产生重复角色。
WITH required_roles(code, name, role_order, description) AS (
    VALUES
      ('ADMIN', '系统管理员', 1, '系统管理员：全部模块、全部数据与高风险操作'),
      ('PLAN_SUPERVISOR', '计划主管', 2, '计划主管：排产审批、锁定解锁与计划规则维护'),
      ('PLANNER', '计划员', 3, '计划员：辅助排程、正式排产与计划调整'),
      ('SALES', '销售员', 4, '销售员：查看客户与订单相关排程数据'),
      ('WORKSHOP', '车间主任', 5, '车间主任：查看本部门生产与资源排程'),
      ('MAINTENANCE', '维修员', 6, '维修员：查看设备状态与维修相关数据')
)
UPDATE sys_role r
SET name = rr.name,
    "order" = rr.role_order,
    status = '0',
    description = COALESCE(NULLIF(r.description, ''), rr.description),
    updated_time = NOW()
FROM required_roles rr
WHERE r.tenant_id = '1' AND r.code = rr.code;

-- 确保排产和平台权限码存在；已有记录只恢复为启用状态。
INSERT INTO sys_menu (
    uuid, tenant_id, name, title, type, "order", permission,
    hidden, keep_alive, always_show, affix, parent_id,
    status, description, created_time, updated_time
)
VALUES
    ('xinlan-hf-schedule-query', '1', 'XinlanHFScheduleQuery', '查看全部排程', 3, 3390, 'module_xinlan:schedule:query', TRUE, FALSE, FALSE, FALSE, NULL, '0', '高保真角色矩阵：查看排程', NOW(), NOW()),
    ('xinlan-hf-schedule-generate', '1', 'XinlanHFScheduleGenerate', '执行辅助排程', 3, 3391, 'module_xinlan:schedule:generate', TRUE, FALSE, FALSE, FALSE, NULL, '0', '高保真角色矩阵：生成试排方案', NOW(), NOW()),
    ('xinlan-hf-schedule-confirm', '1', 'XinlanHFScheduleConfirm', '正式排产', 3, 3392, 'module_xinlan:schedule:confirm', TRUE, FALSE, FALSE, FALSE, NULL, '0', '高保真角色矩阵：正式排产', NOW(), NOW()),
    ('xinlan-hf-schedule-lock', '1', 'XinlanHFScheduleLock', '锁定计划', 3, 3393, 'module_xinlan:schedule:lock', TRUE, FALSE, FALSE, FALSE, NULL, '0', '高保真角色矩阵：锁定任务', NOW(), NOW()),
    ('xinlan-hf-schedule-unlock', '1', 'XinlanHFScheduleUnlock', '解锁计划', 3, 3394, 'module_xinlan:schedule:unlock', TRUE, FALSE, FALSE, FALSE, NULL, '0', '高保真角色矩阵：解锁任务', NOW(), NOW()),
    ('xinlan-hf-route-update', '1', 'XinlanHFRouteUpdate', '修改固定工艺映射', 3, 3395, 'module_xinlan:process_route:update', TRUE, FALSE, FALSE, FALSE, NULL, '0', '高保真角色矩阵：修改工艺路线', NOW(), NOW()),
    ('xinlan-hf-param-update', '1', 'XinlanHFParamUpdate', '系统设置', 3, 3396, 'module_system:param:update', TRUE, FALSE, FALSE, FALSE, NULL, '0', '高保真角色矩阵：系统设置', NOW(), NOW()),
    ('xinlan-hf-log-query', '1', 'XinlanHFLogQuery', '查看审计日志', 3, 3397, 'module_system:log:query', TRUE, FALSE, FALSE, FALSE, NULL, '0', '高保真角色矩阵：查看审计日志', NOW(), NOW())
ON CONFLICT (uuid) DO UPDATE SET
    permission = EXCLUDED.permission,
    title = EXCLUDED.title,
    status = '0',
    updated_time = NOW();

-- 先清理本迁移管理的 8 个业务权限，避免重复执行后残留错误授权。
DELETE FROM sys_role_menus rm
USING sys_role r, sys_menu m
WHERE rm.role_id = r.id
  AND rm.menu_id = m.id
  AND r.code IN ('ADMIN', 'PLAN_SUPERVISOR', 'PLANNER', 'SALES', 'WORKSHOP', 'MAINTENANCE')
  AND m.permission IN (
      'module_xinlan:schedule:query',
      'module_xinlan:schedule:generate',
      'module_xinlan:schedule:confirm',
      'module_xinlan:schedule:lock',
      'module_xinlan:schedule:unlock',
      'module_xinlan:process_route:update',
      'module_system:param:update',
      'module_system:log:query'
  );

-- 角色权限矩阵：角色 code 是后端真实口径，页面显示名称来自 sys_role.name。
WITH grants(role_code, permission) AS (
    VALUES
      ('ADMIN', 'module_xinlan:schedule:query'),
      ('ADMIN', 'module_xinlan:schedule:generate'),
      ('ADMIN', 'module_xinlan:schedule:confirm'),
      ('ADMIN', 'module_xinlan:schedule:lock'),
      ('ADMIN', 'module_xinlan:schedule:unlock'),
      ('ADMIN', 'module_xinlan:process_route:update'),
      ('ADMIN', 'module_system:param:update'),
      ('ADMIN', 'module_system:log:query'),
      ('PLAN_SUPERVISOR', 'module_xinlan:schedule:query'),
      ('PLAN_SUPERVISOR', 'module_xinlan:schedule:generate'),
      ('PLAN_SUPERVISOR', 'module_xinlan:schedule:confirm'),
      ('PLAN_SUPERVISOR', 'module_xinlan:schedule:lock'),
      ('PLAN_SUPERVISOR', 'module_xinlan:schedule:unlock'),
      ('PLAN_SUPERVISOR', 'module_xinlan:process_route:update'),
      ('PLAN_SUPERVISOR', 'module_system:log:query'),
      ('PLANNER', 'module_xinlan:schedule:query'),
      ('PLANNER', 'module_xinlan:schedule:generate'),
      ('PLANNER', 'module_xinlan:schedule:confirm'),
      ('PLANNER', 'module_xinlan:schedule:lock'),
      ('PLANNER', 'module_xinlan:schedule:adjust'),
      ('SALES', 'module_xinlan:schedule:query'),
      ('WORKSHOP', 'module_xinlan:schedule:query'),
      ('MAINTENANCE', 'module_xinlan:schedule:load')
)
INSERT INTO sys_role_menus(tenant_id, role_id, menu_id)
SELECT r.tenant_id, r.id, m.id
FROM grants g
JOIN sys_role r ON r.code = g.role_code AND r.status = '0'
JOIN sys_menu m ON m.permission = g.permission AND m.status = '0'
WHERE NOT EXISTS (
    SELECT 1 FROM sys_role_menus x
    WHERE x.tenant_id = r.tenant_id AND x.role_id = r.id AND x.menu_id = m.id
);

-- 系统管理员与超级管理员保持同一业务口径：系统管理员角色拥有全部启用的按钮权限。
-- 超级管理员是后端 bypass，系统管理员是数据库授权；两者最终可用权限保持一致。
INSERT INTO sys_role_menus(tenant_id, role_id, menu_id)
SELECT r.tenant_id, r.id, m.id
FROM sys_role r
JOIN sys_menu m ON m.tenant_id = r.tenant_id
WHERE r.code = 'ADMIN'
  AND r.status = '0'
  AND m.status = '0'
  AND m.type = 3
ON CONFLICT DO NOTHING;

COMMIT;

-- 执行后核对每个角色的授权数量。
SELECT r.code, r.name, COUNT(m.id) AS granted_count,
       ARRAY_AGG(m.permission ORDER BY m.permission) AS permissions
FROM sys_role r
LEFT JOIN sys_role_menus rm ON rm.tenant_id = r.tenant_id AND rm.role_id = r.id
LEFT JOIN sys_menu m ON m.id = rm.menu_id
WHERE r.code IN ('ADMIN', 'PLAN_SUPERVISOR', 'PLANNER', 'SALES', 'WORKSHOP', 'MAINTENANCE')
GROUP BY r.code, r.name
ORDER BY CASE r.code
    WHEN 'ADMIN' THEN 1 WHEN 'PLAN_SUPERVISOR' THEN 2 WHEN 'PLANNER' THEN 3
    WHEN 'SALES' THEN 4 WHEN 'WORKSHOP' THEN 5 WHEN 'MAINTENANCE' THEN 6 ELSE 99 END;
