/*
 * 将 admin 账号统一纳入系统角色权限控制。
 * 执行前请确认 admin 是本系统的业务系统管理员；执行后其权限由 ADMIN 角色控制，
 * 不再使用 is_superuser 的全局 bypass。
 */
BEGIN;

UPDATE sys_user
SET is_superuser = FALSE,
    updated_time = NOW()
WHERE username = 'admin';

COMMIT;

SELECT id, username, is_superuser, status
FROM sys_user
WHERE username = 'admin';
