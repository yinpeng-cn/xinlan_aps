/*
 * 合并高保真角色的重复记录。
 * 保留每个租户、每个角色编码最小 ID 的记录，并合并其权限、部门和账号绑定。
 * 只处理六个高保真角色，不删除用户或业务数据。
 */
BEGIN;

CREATE TEMP TABLE xinlan_hf_role_merge ON COMMIT DROP AS
SELECT tenant_id,
       code,
       MIN(id) AS keep_id,
       ARRAY_AGG(id ORDER BY id) AS all_ids
FROM sys_role
WHERE code IN ('ADMIN', 'PLAN_SUPERVISOR', 'PLANNER', 'SALES', 'WORKSHOP', 'MAINTENANCE')
GROUP BY tenant_id, code
HAVING COUNT(*) > 1;

-- 合并重复角色的菜单权限。
INSERT INTO sys_role_menus (tenant_id, role_id, menu_id)
SELECT DISTINCT rm.tenant_id, x.keep_id, rm.menu_id
FROM xinlan_hf_role_merge x
JOIN sys_role_menus rm
  ON rm.tenant_id = x.tenant_id
 AND rm.role_id = ANY(x.all_ids)
ON CONFLICT DO NOTHING;

-- 合并重复角色的数据权限部门。
INSERT INTO sys_role_depts (tenant_id, role_id, dept_id)
SELECT DISTINCT rd.tenant_id, x.keep_id, rd.dept_id
FROM xinlan_hf_role_merge x
JOIN sys_role_depts rd
  ON rd.tenant_id = x.tenant_id
 AND rd.role_id = ANY(x.all_ids)
ON CONFLICT DO NOTHING;

-- 合并账号绑定，避免同一账号重复绑定同一角色。
INSERT INTO sys_user_roles (tenant_id, user_id, role_id)
SELECT DISTINCT ur.tenant_id, ur.user_id, x.keep_id
FROM xinlan_hf_role_merge x
JOIN sys_user_roles ur
  ON ur.tenant_id = x.tenant_id
 AND ur.role_id = ANY(x.all_ids)
ON CONFLICT DO NOTHING;

DELETE FROM sys_role_menus rm
USING xinlan_hf_role_merge x
WHERE rm.tenant_id = x.tenant_id
  AND rm.role_id = ANY(x.all_ids)
  AND rm.role_id <> x.keep_id;

DELETE FROM sys_role_depts rd
USING xinlan_hf_role_merge x
WHERE rd.tenant_id = x.tenant_id
  AND rd.role_id = ANY(x.all_ids)
  AND rd.role_id <> x.keep_id;

DELETE FROM sys_user_roles ur
USING xinlan_hf_role_merge x
WHERE ur.tenant_id = x.tenant_id
  AND ur.role_id = ANY(x.all_ids)
  AND ur.role_id <> x.keep_id;

DELETE FROM sys_role r
USING xinlan_hf_role_merge x
WHERE r.tenant_id = x.tenant_id
  AND r.id = ANY(x.all_ids)
  AND r.id <> x.keep_id;

COMMIT;

SELECT id, tenant_id, code, name, status, "order"
FROM sys_role
WHERE code IN ('ADMIN', 'PLAN_SUPERVISOR', 'PLANNER', 'SALES', 'WORKSHOP', 'MAINTENANCE')
ORDER BY tenant_id, "order", id;
