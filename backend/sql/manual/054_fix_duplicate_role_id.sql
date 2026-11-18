/*
 * 修复角色主键重复。
 * 截图已确认 ADMIN 与 PLAN_SUPERVISOR 共用了 id=1；SQLAlchemy 会按主键合并结果，
 * 因此计划主管虽然在表中存在，却不会被接口完整返回。
 *
 * 执行本脚本后，请继续执行 052_xinlan_high_fidelity_role_permissions.sql，
 * 重新建立六个角色的权限关联。
 */
BEGIN;

DO $$
DECLARE
    duplicate_count integer;
    supervisor_ctid tid;
    new_role_id integer;
BEGIN
    SELECT COUNT(*)
    INTO duplicate_count
    FROM sys_role
    WHERE tenant_id = '1'
      AND code = 'PLAN_SUPERVISOR';

    IF duplicate_count <> 1 THEN
        RAISE EXCEPTION 'PLAN_SUPERVISOR 应只有 1 条记录，当前为 % 条，请先人工核对 sys_role', duplicate_count;
    END IF;

    SELECT ctid INTO supervisor_ctid
    FROM sys_role
    WHERE tenant_id = '1' AND code = 'PLAN_SUPERVISOR';

    SELECT COALESCE(MAX(id), 0) + 1 INTO new_role_id FROM sys_role;

    -- 仅修复计划主管这条错误记录，保留其他角色 ID 和现有权限关系。
    UPDATE sys_role
    SET id = new_role_id,
        updated_time = NOW()
    WHERE ctid = supervisor_ctid;

    IF pg_get_serial_sequence('sys_role', 'id') IS NOT NULL THEN
        PERFORM setval(pg_get_serial_sequence('sys_role', 'id'), new_role_id, true);
    END IF;
END $$;

COMMIT;

SELECT tenant_id, id, code, name, status, "order"
FROM sys_role
WHERE tenant_id = '1'
  AND code IN ('ADMIN', 'PLAN_SUPERVISOR', 'PLANNER', 'SALES', 'WORKSHOP', 'MAINTENANCE')
ORDER BY "order", id;
