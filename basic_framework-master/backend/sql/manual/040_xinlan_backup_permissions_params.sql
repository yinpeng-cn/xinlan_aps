-- ============================================================================
-- 鑫兰辅助排程 · 040：设置页「备份与恢复」做实所需的底座
-- 目标库：xinlan_auxiliary_schedule
--
-- 两段写操作 + 一段说明：
--   § 1 登记 4 个按钮权限码 module_xinlan:backup:query/create/download/verify，
--       并授给「管理员角色」(role_id=1)
--   § 2 新增 5 个 sys_param 运行参数（自动备份开关 / 时间 / 保留天数 /
--       单次超时 / pg 工具目录）
--   § 3 说明：备份档案表 xinlan_backup_record 由后端启动时 ORM 自动建，不写 DDL
--
-- 本脚本可重复执行（全部 WHERE NOT EXISTS 幂等）。
-- 依据：integration/controller.py 的四个新接口已按这四码鉴权；
--       integration/backup.py 从这五个键读取策略。
-- ============================================================================

BEGIN;

-- ----------------------------------------------------------------------------
-- § 1 备份相关的按钮权限码
--
-- 现状：只有超管账号能访问（超管绕过校验），普通角色点「创建当前备份」会 403。
-- 口径：与 039 里 xinlan-sync-query 同形 —— type=3（按钮）、parent_id 留空、
--       hidden=TRUE、status='0'、tenant_id='1'；序号接 039 的 353 之后。
-- ----------------------------------------------------------------------------
INSERT INTO public.sys_menu
    (name, type, "order", permission, icon, route_name, route_path, component_path,
     redirect, hidden, keep_alive, always_show, title, params, affix, parent_id,
     uuid, status, description, created_time, updated_time, tenant_id)
SELECT v.name, 3, v."order", v.permission, NULL, NULL, NULL, NULL,
       NULL, TRUE, FALSE, FALSE, v.title, NULL, FALSE, NULL,
       v.uuid, '0', v.description, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, '1'
FROM (VALUES
    ('XinlanBackupQuery',    354, 'module_xinlan:backup:query',    'xinlan-backup-query',    '备份档案查询', '查看整库备份档案、自动备份策略与最近恢复演练'),
    ('XinlanBackupCreate',   355, 'module_xinlan:backup:create',   'xinlan-backup-create',   '创建整库备份', '调用 pg_dump 生成自定义格式归档并落盘 backend/backups'),
    ('XinlanBackupDownload', 356, 'module_xinlan:backup:download', 'xinlan-backup-download', '下载备份归档', '下载单个 .dump 归档文件'),
    ('XinlanBackupVerify',   357, 'module_xinlan:backup:verify',   'xinlan-backup-verify',   '恢复演练',     'pg_restore --list 校验归档可读；不写业务库、不是一键回滚')
) AS v(name, "order", permission, uuid, title, description)
WHERE NOT EXISTS (SELECT 1 FROM public.sys_menu m WHERE m.uuid = v.uuid);

-- 授给「管理员角色」，使权限矩阵里这四行对该角色是「已勾选」的真实状态
INSERT INTO public.sys_role_menus (tenant_id, role_id, menu_id)
SELECT '1', 1, m.id
FROM public.sys_menu m
WHERE m.uuid IN ('xinlan-backup-query','xinlan-backup-create',
                 'xinlan-backup-download','xinlan-backup-verify')
  AND NOT EXISTS (SELECT 1 FROM public.sys_role_menus rm
                  WHERE rm.role_id = 1 AND rm.menu_id = m.id);

-- ----------------------------------------------------------------------------
-- § 2 自动备份策略参数（sys_param）
--
-- config_type=FALSE 表示非内置、可在页面上改。
-- 键名符合 params/schema.py 校验：小写字母开头，仅 [a-z0-9_.-]。
--
-- xinlan_backup_time 默认 02:30：错开每天 03:30 的 ERP 全量迁移，
-- 避免备份归档里混进迁移中途的半成品状态。
-- 改完时间需重启后端，定时任务才会按新时间重新登记。
--
-- xinlan_pg_bin_dir 默认 D:\pgsql\bin：本机 pg_dump/pg_restore 的实际位置
-- （版本 18.4，服务端 PostgreSQL 同机可达）。留空则退回按 PATH 查找；
-- 一体机（192.168.16.141）部署时若工具在别处，改这一项即可。
-- ----------------------------------------------------------------------------
INSERT INTO public.sys_param
    (config_name, config_key, config_value, config_type, status, description, tenant_id, uuid, created_time, updated_time)
SELECT v.config_name, v.config_key, v.config_value, FALSE, '0', v.description, '1', v.config_key, now(), now()
FROM (VALUES
    ('整库自动备份',     'xinlan_backup_enabled',           'true',   '每日定时 pg_dump 整库备份的总开关；关闭后只保留手动备份'),
    ('整库自动备份时间', 'xinlan_backup_time',              '02:30',  '每日执行时刻 HH:MM（错开 03:30 的 ERP 全量迁移），改后需重启后端'),
    ('备份保留天数',     'xinlan_backup_keep_days',         '14',     '归档文件保留天数，超期删除文件并把记录标为 EXPIRED；0 表示不删'),
    ('单次备份超时(秒)', 'xinlan_backup_timeout_seconds',   '1800',   'pg_dump 单次最长允许秒数，超时判失败并删除半成品归档'),
    ('PG工具目录',       'xinlan_pg_bin_dir',               'D:\pgsql\bin', 'pg_dump / pg_restore 所在目录；留空则按系统 PATH 查找')
) AS v(config_name, config_key, config_value, description)
WHERE NOT EXISTS (SELECT 1 FROM public.sys_param p WHERE p.config_key = v.config_key);

-- ----------------------------------------------------------------------------
-- § 3 备份档案表：不需要手写 DDL
--
-- 本次在 integration/model.py 新增 BackupRecordModel → 表 xinlan_backup_record
-- （备份编号/类型/状态/文件名/字节数/SHA256/对象数/规则版本/计划版本/操作人/
--   起止时间/耗时 + 恢复演练四列），由后端启动时的 ORM create_all
-- （app/scripts/initialize.py → app/core/database.py:112）自动建立。
-- 手写 DDL 若与模型有任何出入，create_all 会因「表已存在」跳过，
-- 反而留下列不匹配，故此处不建表。
-- ----------------------------------------------------------------------------
COMMIT;

-- ============================================================================
-- 复核（只读）
-- ============================================================================
SELECT permission AS 权限码, name AS 名称, "order" AS 序号, uuid
  FROM public.sys_menu
 WHERE uuid IN ('xinlan-backup-query','xinlan-backup-create',
                'xinlan-backup-download','xinlan-backup-verify')
 ORDER BY "order";

SELECT count(*) AS 管理员角色已授xinlan权限数
  FROM public.sys_role_menus rm JOIN public.sys_menu m ON m.id = rm.menu_id
 WHERE rm.role_id = 1 AND m.permission LIKE 'module_xinlan:%';

SELECT config_key AS 参数键, config_value AS 值, config_name AS 名称
  FROM public.sys_param WHERE config_key LIKE 'xinlan_backup_%' OR config_key = 'xinlan_pg_bin_dir'
 ORDER BY config_key;
