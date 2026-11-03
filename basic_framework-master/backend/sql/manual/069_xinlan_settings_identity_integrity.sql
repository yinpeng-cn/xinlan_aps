-- 修复导入后的系统参数ID碰撞及自增序列；不改业务参数值，不涉及备份功能。
-- 角色ID若已重复须先人工核对关联，不能自动把用户权限归给任意角色。
BEGIN;
LOCK TABLE public.sys_param, public.sys_role IN ACCESS EXCLUSIVE MODE;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM public.sys_role GROUP BY id HAVING count(*) > 1) THEN
    RAISE EXCEPTION 'sys_role contains duplicate IDs; resolve role associations before migration';
  END IF;
END $$;
WITH ranked AS (
  SELECT ctid, row_number() OVER (PARTITION BY id ORDER BY created_time NULLS LAST, uuid) AS n
  FROM public.sys_param
), moved AS (
  SELECT ctid, (SELECT coalesce(max(id),0) FROM public.sys_param)
    + row_number() OVER (ORDER BY ctid) AS new_id FROM ranked WHERE n > 1
)
UPDATE public.sys_param p SET id = moved.new_id FROM moved WHERE p.ctid = moved.ctid;
CREATE UNIQUE INDEX IF NOT EXISTS ux_sys_param_settings_id ON public.sys_param(id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_sys_role_settings_id ON public.sys_role(id);
SELECT setval(pg_get_serial_sequence('public.sys_param','id'), greatest(coalesce(max(id),0),1), coalesce(max(id),0)>0) FROM public.sys_param;
SELECT setval(pg_get_serial_sequence('public.sys_role','id'), greatest(coalesce(max(id),0),1), coalesce(max(id),0)>0) FROM public.sys_role;
COMMIT;
